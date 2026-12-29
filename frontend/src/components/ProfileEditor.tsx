import type { Profile } from '../types';
import Icon from './Icon';

interface Props {
  profile: Profile;
  onChange: (field: keyof Profile, value: string) => void;
  rows?: number;
  disabled?: boolean;
  stacked?: boolean;
}

const FIELDS = [
  { key: 'jd', label: '目标岗位 JD', icon: 'briefcase', placeholder: '粘贴岗位职责与任职要求…' },
  { key: 'resume', label: '我的简历', icon: 'resume', placeholder: '粘贴你的工作经历、项目经验与技能…' },
] as const;

export default function ProfileEditor({ profile, onChange, rows = 10, disabled, stacked }: Props) {
  return (
    <div className={stacked ? 'profile-stack' : 'profile-grid'}>
      {FIELDS.map((field) => {
        const id = `${stacked ? 'context' : 'analyze'}-${field.key}`;
        return (
          <div className="editor-field" key={field.key}>
            <div className="field-heading">
              <label htmlFor={id}><Icon name={field.icon} size={16} />{field.label}</label>
              <span className="muted">{profile[field.key].length} 字</span>
            </div>
            <textarea
              id={id}
              rows={rows}
              value={profile[field.key]}
              placeholder={field.placeholder}
              disabled={disabled}
              onChange={(event) => onChange(field.key, event.target.value)}
            />
          </div>
        );
      })}
    </div>
  );
}
